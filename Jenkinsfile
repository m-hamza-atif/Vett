pipeline {
    agent { label 'vett-local' }
    options {
        skipDefaultCheckout()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 105, unit: 'MINUTES')
    }
    parameters {
        booleanParam(name: 'DEMONSTRATE_FAILURE', defaultValue: false, description: 'Exercise rollback with a missing gateway image in the local rehearsal job.')
        booleanParam(name: 'RUN_EVALUATION', defaultValue: false, description: 'Run the nightly retrieval and recorded agent checks for this build.')
    }
    triggers {
        pollSCM('H/2 * * * *')
        cron('TZ=Asia/Karachi\nH 3 * * *')
    }
    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                script {
                    if (env.JOB_NAME == 'vett-rehearsal') {
                        sh 'cp -a /vett-rehearsal/source/. .'
                        env.SOURCE_REVISION = sh(script: 'cat /vett-rehearsal/fingerprint', returnStdout: true).trim()
                        env.IMAGE_TAG = sh(script: 'cat /vett-rehearsal/tag', returnStdout: true).trim()
                        def base = sh(script: 'cat /vett-rehearsal/base', returnStdout: true).trim()
                        echo "Frozen working tree ${env.IMAGE_TAG}, based on ${base}"
                    } else {
                        if (params.DEMONSTRATE_FAILURE) {
                            error('The deliberately missing image is restricted to the local rehearsal.')
                        }
                        checkout scm
                        env.SOURCE_REVISION = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                        env.IMAGE_TAG = env.SOURCE_REVISION.take(7)
                    }
                    currentBuild.description = "${env.IMAGE_TAG} · ${env.SOURCE_REVISION}"
                    writeFile(file: 'delivery-evidence/revision.txt', text: "${env.SOURCE_REVISION}\n")
                }
            }
        }
        stage('Build & Tag') {
            when { expression { !params.DEMONSTRATE_FAILURE } }
            steps {
                sh 'python3 -m scripts.kubernetes.release build --tag "$IMAGE_TAG" --revision "$SOURCE_REVISION"'
            }
        }
        stage('Push to Registry') {
            when { expression { !params.DEMONSTRATE_FAILURE } }
            steps {
                sh 'python3 -m scripts.kubernetes.release push --tag "$IMAGE_TAG"'
            }
        }
        stage('Deploy to Cluster') {
            steps {
                withCredentials([file(credentialsId: 'vett-kind-kubeconfig', variable: 'KUBECONFIG')]) {
                    sh '''
                        set -eu
                        if [ "$DEMONSTRATE_FAILURE" = true ]; then
                            gateway=deployment/gateway-data
                            revision=$(kubectl -n idea-validator get "$gateway" -o json | python3 -c 'import json, sys; print(json.load(sys.stdin)["metadata"]["annotations"]["deployment.kubernetes.io/revision"])')
                            image=$(kubectl -n idea-validator get "$gateway" -o 'jsonpath={.spec.template.spec.containers[0].image}')
                            promoted=$(kubectl -n idea-validator get cm vett-active-release -o 'jsonpath={.data.tag}')
                            test "$image" = "localhost:5001/vett/gateway-data:$promoted"
                            kubectl -n idea-validator rollout status "$gateway" --timeout=45s
                            restore() {
                                kubectl -n idea-validator rollout undo "$gateway" --to-revision="$revision"
                                kubectl -n idea-validator rollout status "$gateway" --timeout=160s
                                restored=$(kubectl -n idea-validator get "$gateway" -o 'jsonpath={.spec.template.spec.containers[0].image}')
                                test "$image" = "$restored"
                                echo "$restored" > delivery-evidence/restored-image.txt
                            }
                            trap restore EXIT
                            kubectl -n idea-validator set image "$gateway" 'gateway-data=localhost:5001/vett/gateway-data:deliberately-missing' --field-manager=vett-delivery
                            if kubectl -n idea-validator rollout status "$gateway" --timeout=45s >delivery-evidence/failed-rollout.txt 2>&1; then
                                echo 'The deliberately missing image unexpectedly rolled out' >&2
                                exit 1
                            fi
                            cat delivery-evidence/failed-rollout.txt
                            kubectl -n idea-validator get pods -l app=gateway-data -o json >delivery-evidence/failed-pods.json
                            grep -Eq 'ErrImagePull|ImagePullBackOff' delivery-evidence/failed-pods.json
                            echo 'Controlled demonstration: gateway rollout failed after selecting a deliberately missing image' >&2
                            exit 1
                        fi
                        python3 -m scripts.kubernetes.release deploy --tag "$IMAGE_TAG"
                        python3 -m scripts.kubernetes.release ingest --name "jenkins-$BUILD_NUMBER-$(date +%s)-ingestion"
                    '''
                }
            }
        }
        stage('Smoke Test') {
            steps {
                sh '''
                    set -eu
                    set -- --complete
                    if [ "$JOB_NAME" = vett-rehearsal ]; then set --; fi
                    bash scripts/smoke_test.sh "$VETT_INGRESS_URL" delivery-evidence/smoke.json "$@"
                '''
            }
        }
        stage('Nightly Evaluation') {
            when {
                anyOf {
                    triggeredBy 'TimerTrigger'
                    expression { params.RUN_EVALUATION }
                }
            }
            steps {
                withCredentials([file(credentialsId: 'vett-kind-kubeconfig', variable: 'KUBECONFIG')]) {
                    sh '''
                        set -eu
                        python3 -m scripts.kubernetes.release build --tag "$IMAGE_TAG" --revision "$SOURCE_REVISION" --evaluation-image
                        python3 -m scripts.kubernetes.release push --tag "$IMAGE_TAG" --evaluation-image
                        python3 -m scripts.kubernetes.release evaluate --tag "$IMAGE_TAG" --name "jenkins-$BUILD_NUMBER-$(date +%s)-evaluation"
                    '''
                }
            }
        }
        stage('Record Release') {
            steps {
                withCredentials([file(credentialsId: 'vett-kind-kubeconfig', variable: 'KUBECONFIG')]) {
                    sh 'python3 -m scripts.kubernetes.release promote --tag "$IMAGE_TAG" --revision "$SOURCE_REVISION"'
                }
            }
        }
    }
    post {
        unsuccessful {
            script {
                if (fileExists('delivery-evidence/previous.yaml')) {
                    withCredentials([file(credentialsId: 'vett-kind-kubeconfig', variable: 'KUBECONFIG')]) {
                        sh 'python3 -m scripts.kubernetes.release rollback'
                    }
                }
            }
        }
        cleanup {
            archiveArtifacts artifacts: 'delivery-evidence/**/*', allowEmptyArchive: true
        }
    }
}
